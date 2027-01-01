import { formatNumber } from '@nyxon/nasim';
import { language } from './language';
import { t } from './strings';

const zone = 'Asia/Tehran';
const locale = language === 'fa' ? 'fa-IR-u-ca-persian' : 'en-GB';
const short = new Intl.DateTimeFormat(locale, {
  timeZone: zone, day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit',
});
const long = new Intl.DateTimeFormat(locale, {
  timeZone: zone, weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false,
});
const dayName = new Intl.DateTimeFormat(locale, { timeZone: zone, day: 'numeric', month: 'long' });
const dayNumber = new Intl.DateTimeFormat(locale, { timeZone: zone, day: 'numeric' });
const decimal = new Intl.NumberFormat(language === 'fa' ? 'fa-IR' : 'en-US', { maximumFractionDigits: 1 });

export const moment = (stamp: number) => short.format(stamp * 1000);
/** Browsers put the Persian year first, so the order is set here for both languages. */
export const fullMoment = (stamp: number) => {
  const part = Object.fromEntries(long.formatToParts(stamp * 1000).map((item) => [item.type, item.value]));
  return t.units.fullMoment(part.weekday ?? '', `${part.day} ${part.month} ${part.year}`, `${part.hour}:${part.minute}`);
};
/** A day as the server names it («2026-12-31»). Noon, so no time zone moves it to another day. */
export const day = (iso: string) => dayName.format(new Date(`${iso}T12:00:00Z`));
export const dayOfMonth = (iso: string) => dayNumber.format(new Date(`${iso}T12:00:00Z`));

export function size(bytes: number) {
  const units = t.units.bytes;
  let value = bytes;
  let unit = 0;
  while (value >= 1000 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${decimal.format(value)} ${units[unit]}`;
}

export function minutes(value: number) {
  if (value % 1440 === 0) return t.units.days(formatNumber(value / 1440));
  if (value % 60 === 0) return t.units.hours(formatNumber(value / 60));
  return t.units.minutes(formatNumber(value));
}

export function ago(stamp: number) {
  const seconds = Math.max(0, Date.now() / 1000 - stamp);
  if (seconds < 60) return t.units.now;
  if (seconds < 3600) return t.units.ago(t.units.minutes(formatNumber(Math.floor(seconds / 60))));
  if (seconds < 86400) return t.units.ago(t.units.hours(formatNumber(Math.floor(seconds / 3600))));
  return t.units.ago(t.units.days(formatNumber(Math.floor(seconds / 86400))));
}
