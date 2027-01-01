"""The clock of the hub: starts due backups, sends finished ones, and says when a server goes quiet."""
import json
import logging
import os
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import db, destinations, security, sources, storage, words

log = logging.getLogger("hub")
RUN_LIMIT = 2 * 3600
FAILS_BEFORE_ALERT = 3
RETRY_AFTER = 600
LOW_DISK = 0.05
START_GRACE = 900  # after the hub was off every server looks late until its next backup


# ------------------------------------------------------------------ runs

def start_run(server, cause):
    """Opens a run and sets the next one. The caller must have checked that nothing is running."""
    at, step = db.now(), server["interval_minutes"] * 60
    planned = server["next_run_at"] + step
    with db.tx():
        db.update("servers", server["id"], next_run_at=planned if planned > at else at + step)
        return db.insert("runs", server_id=server["id"], cause=cause, status="running", started_at=at)


def add_result(run_id, error="", new=False, same=False):
    with db.tx():
        run = db.one("SELECT * FROM runs WHERE id = ?", run_id)
        if not run or run["status"] != "running":
            return
        db.update("runs", run_id, saved=run["saved"] + new, same=run["same"] + same,
                  error="\n".join(filter(None, [run["error"], error[:600]])) or None)


def finish_run(run_id):
    with db.tx():
        run = db.one("SELECT * FROM runs WHERE id = ?", run_id)
        if not run or run["status"] != "running":
            return
        good = run["saved"] + run["same"]
        if run["error"] or not good:
            status = "partial" if good else "failed"
        else:
            status = "ok" if run["saved"] else "unchanged"
        error = run["error"] or (None if good else "سرور هیچ بکاپی نفرستاد")
        db.update("runs", run_id, status=status, error=error, finished_at=db.now())
        server = db.one("SELECT * FROM servers WHERE id = ?", run["server_id"])
        if status in ("ok", "unchanged"):
            db.update("servers", server["id"], last_ok_at=db.now(), last_error=None, fail_count=0)
        else:
            # A daily server must not wait a day for its next try.
            db.update("servers", server["id"], last_error=error, fail_count=server["fail_count"] + 1,
                      next_run_at=min(server["next_run_at"], db.now() + RETRY_AFTER))


def receive(server, run_id, archive):
    """Files one archive and notes it on the run. Raises BadArchive."""
    try:
        ident, new = storage.save(server["id"], run_id, archive)
    except storage.BadArchive as error:
        add_result(run_id, error=str(error))
        raise
    add_result(run_id, new=new, same=not new)
    return ident, new


def running(server_id):
    return db.one("SELECT * FROM runs WHERE server_id = ? AND status = 'running'", server_id)


def close_lost_runs(limit=RUN_LIMIT):
    for run in db.rows("SELECT id FROM runs WHERE status = 'running' AND started_at <= ?", db.now() - limit):
        add_result(run["id"], error="بکاپ نیمه‌کاره ماند")
        finish_run(run["id"])


def pull(server, run_id):
    """SSH and API servers: the hub does the work itself."""
    try:
        with storage.workdir() as work:
            secrets = security.unseal(server["secrets"])
            if server["mode"] == "ssh":
                results = sources.ssh_collect(server, secrets, work)
            else:
                results = [(*sources.api_collect(server, secrets, work), "")]
            for panel, archive, error in results:
                if error:
                    add_result(run_id, error=f"{panel}: {error}")
                    continue
                try:
                    receive(server, run_id, archive)
                except storage.BadArchive:
                    pass
        fresh = {"last_seen": db.now()}
        if server["mode"] == "ssh":
            fresh.update(host_key=server["host_key"], detected=json.dumps(server.get("found", [])))
        db.update("servers", server["id"], **fresh)
    except sources.SourceError as error:
        add_result(run_id, error=str(error))
    except Exception as error:
        log.exception("backup of server %s", server["id"])
        add_result(run_id, error=f"خطای داخلی: {type(error).__name__}")
    finally:
        finish_run(run_id)


# ------------------------------------------------------------------ status

def status_of(server):
    if not server["enabled"]:
        return "paused"
    if server["fail_count"]:
        return "failing"
    if server["last_ok_at"] is None:
        # A new server has one interval, and at least ten minutes, to send its first backup.
        return "waiting" if db.now() - server["created_at"] < max(600, server["interval_minutes"] * 120) else "late"
    return "late" if db.now() - server["last_ok_at"] > max(600, server["interval_minutes"] * 180) else "ok"


def check_alerts():
    for server in db.rows("SELECT * FROM servers WHERE enabled = 1"):
        status = status_of(server)
        bad = status == "late" or server["fail_count"] >= FAILS_BEFORE_ALERT
        name = destinations.plain(server["name"])
        if bad and not server["alerted"]:
            db.update("servers", server["id"], alerted=1)
            when = destinations.when(server["last_ok_at"]) if server["last_ok_at"] else words.say("هنوز هیچ")
            destinations.alert(words.say("⚠️ بکاپ «{name}» انجام نمی‌شود.\nآخرین بکاپ سالم: {when}").format(name=name, when=when))
        elif status == "ok" and server["alerted"]:
            db.update("servers", server["id"], alerted=0)
            destinations.alert(words.say("✅ بکاپ «{name}» دوباره انجام می‌شود.").format(name=name))


def check_disk():
    """A full disk stops every backup at once, so it is said before that, and once."""
    disk = storage.usage()
    low = disk["free"] < max(2 << 30, disk["total"] * LOW_DISK)
    if low and not db.setting("disk_alerted"):
        db.set_setting("disk_alerted", True)
        destinations.alert(words.say("⚠️ فضای بکاپ هاب رو به پایان است: {free} باقی مانده.")
                           .format(free=destinations.file_size(disk["free"])))
    elif not low and db.setting("disk_alerted") and disk["free"] > disk["total"] * LOW_DISK * 1.5:
        db.set_setting("disk_alerted", False)


# ------------------------------------------------------------------ deliveries

def plan_deliveries():
    """Queues the newest backup of every panel for each destination whose turn has come."""
    at = db.now()
    newest = db.rows("SELECT MAX(id) AS id, server_id, panel FROM backups GROUP BY server_id, panel")
    chosen = {row["id"]: row["destinations"] for row in db.rows("SELECT id, destinations FROM servers")}
    for target in db.rows("SELECT id, every_minutes FROM destinations WHERE enabled = 1"):
        for item in newest:
            only = chosen.get(item["server_id"])
            if only is not None and target["id"] not in json.loads(only):
                continue
            pair = (target["id"], item["server_id"], item["panel"])
            if db.one("SELECT 1 FROM deliveries WHERE destination_id = ? AND backup_id = ?", target["id"], item["id"]):
                continue
            # A few seconds of slack, or a 60 minute gap drifts to every second hourly backup.
            if db.one("SELECT 1 FROM deliveries WHERE destination_id = ? AND server_id = ? AND panel = ? AND manual = 0 "
                      "AND (status = 'pending' OR created_at > ?)", *pair, at - target["every_minutes"] * 60 + 30):
                continue
            queue_delivery(target["id"], item["server_id"], item["panel"], item["id"])


def queue_delivery(destination_id, server_id, panel, backup_id, manual=0):
    return db.insert("deliveries", destination_id=destination_id, server_id=server_id, panel=panel,
                     backup_id=backup_id, manual=manual, status="pending", next_try_at=db.now(), created_at=db.now())


def deliver(delivery):
    if not delivery["parts_done"] and not delivery["manual"]:
        # It waited (network, rate limit): send the newest backup instead of an old one.
        newest = db.value("SELECT MAX(id) FROM backups WHERE server_id = ? AND panel = ?",
                          delivery["server_id"], delivery["panel"])
        if newest and newest != delivery["backup_id"]:
            db.update("deliveries", delivery["id"], backup_id=newest)
            delivery["backup_id"] = newest
    attempts = delivery["attempts"] + 1
    try:
        destinations.send_backup(delivery)
    except destinations.SendError as error:
        db.update("destinations", delivery["destination_id"], last_error=str(error))
        # A rate limit is not a failure, so it does not use up an attempt.
        limited = error.retry_after > 0
        if error.fatal or (attempts >= destinations.MAX_ATTEMPTS and not limited):
            db.update("deliveries", delivery["id"], status="failed", attempts=attempts, error=str(error),
                      finished_at=db.now())
            clear_outbox(delivery["id"])
        else:
            wait = error.retry_after or min(3600, 30 * 2 ** attempts)
            db.update("deliveries", delivery["id"], attempts=delivery["attempts"] + (not limited), error=str(error),
                      next_try_at=db.now() + wait)
    except Exception as error:
        log.exception("delivery %s", delivery["id"])
        db.update("deliveries", delivery["id"], status="failed", attempts=attempts, finished_at=db.now(),
                  error=f"خطای داخلی: {type(error).__name__}")
        clear_outbox(delivery["id"])
    else:
        with db.tx():
            db.update("deliveries", delivery["id"], status="ok", attempts=attempts, error=None, finished_at=db.now())
            db.update("destinations", delivery["destination_id"], last_ok_at=db.now(), last_error=None)


def clear_outbox(delivery_id):
    for path in storage.folder("outbox").glob(f"{delivery_id}-*"):
        path.unlink(missing_ok=True)


# ------------------------------------------------------------------ loops

class Worker:
    def __init__(self):
        self.stop = threading.Event()
        self.started = time.time()
        self.pool = ThreadPoolExecutor(max_workers=int(os.environ.get("HUB_WORKERS", "6")), thread_name_prefix="pull")
        self.senders = {}  # destination id -> its current job: a slow one must not hold up the others
        self.send_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="send")

    def start(self):
        # After a restart no thread is left behind a running pull; an agent's run may still be going on.
        for run in db.rows("SELECT r.id FROM runs r JOIN servers s ON s.id = r.server_id "
                           "WHERE r.status = 'running' AND s.mode IN ('ssh', 'api')"):
            add_result(run["id"], error="هاب وسط بکاپ دوباره راه‌اندازی شد")
            finish_run(run["id"])
        for path in storage.folder("tmp").iterdir():
            if time.time() - path.stat().st_mtime > 86400:
                shutil.rmtree(path, ignore_errors=True) if path.is_dir() else path.unlink(missing_ok=True)
        for job, pause in ((self.schedule, 3), (self.send, 3), (self.housekeep, 30)):
            thread = threading.Thread(target=self.loop, args=(job, pause), daemon=True, name=job.__name__)
            thread.start()

    def loop(self, job, pause):
        while not self.stop.wait(pause):
            try:
                job()
            except Exception:
                log.exception("worker: %s", job.__name__)

    def schedule(self):
        for server in db.rows("SELECT * FROM servers WHERE enabled = 1 AND mode IN ('ssh', 'api') "
                              "AND next_run_at <= ? ORDER BY next_run_at", db.now()):
            self.launch(server, "schedule")

    def launch(self, server, cause):
        with db.tx():
            if running(server["id"]):
                return None
            run_id = start_run(server, cause)
        self.pool.submit(pull, server, run_id)
        return run_id

    def send(self):
        plan_deliveries()
        for target in db.rows("SELECT DISTINCT d.destination_id AS id FROM deliveries d JOIN destinations t "
                              "ON t.id = d.destination_id WHERE d.status = 'pending' AND d.next_try_at <= ? "
                              "AND t.enabled = 1", db.now()):
            job = self.senders.get(target["id"])
            if job is None or job.done():
                self.senders[target["id"]] = self.send_pool.submit(self.send_to, target["id"])

    def send_to(self, destination_id):
        for delivery in db.rows("SELECT * FROM deliveries WHERE destination_id = ? AND status = 'pending' "
                                "AND next_try_at <= ? ORDER BY id", destination_id, db.now()):
            if self.stop.is_set():
                return
            deliver(delivery)

    def housekeep(self):
        close_lost_runs()
        if time.time() - self.started > START_GRACE:
            check_alerts()
        check_disk()
        at = db.now()
        db.execute("DELETE FROM sessions WHERE expires_at < ?", at)
        db.execute("DELETE FROM enrollments WHERE expires_at < ?", at)
        db.execute("DELETE FROM runs WHERE started_at < ? AND status != 'running'", at - 60 * 86400)
        # Encrypted copies whose server or destination was removed while they waited.
        waiting = {str(row["id"]) for row in db.rows("SELECT id FROM deliveries WHERE status = 'pending'")}
        for path in storage.folder("outbox").iterdir():
            if path.name.split("-")[0] not in waiting and time.time() - path.stat().st_mtime > 3600:
                path.unlink(missing_ok=True)
        # The newest delivery of a backup that still exists stays: it is the proof that it was sent.
        db.execute("DELETE FROM deliveries WHERE finished_at < ? AND backup_id NOT IN (SELECT id FROM backups)",
                   at - 60 * 86400)

    def close(self):
        self.stop.set()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.send_pool.shutdown(wait=False, cancel_futures=True)
