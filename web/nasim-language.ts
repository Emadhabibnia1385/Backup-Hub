import { fileURLToPath } from 'node:url';
import type { Plugin } from 'vite';

/** Runs before the page is drawn and before any module, so the first paint already has its direction. */
export const languageScript =
  "try{if(localStorage.getItem('hub-language')==='fa'){document.documentElement.lang='fa';document.documentElement.dir='rtl'}}catch(e){}";

const WORDS = fileURLToPath(new URL('./src/words/nasim.ts', import.meta.url)).replaceAll('\\', '/');
const isPersian = "(document.documentElement.lang==='fa')";
const overlay = (over: string) =>
  `\nimport * as english from '${WORDS}';\nif(!${isPersian}){${over.replaceAll('lay(', 'english.lay(')}}\n`;

/** What each of Nasim's word modules gets. The build stops if an update moves one of them. */
const MODULES: Record<string, (code: string) => string> = {
  'strings/toast.js': (code) => `import { toast as english } from '${WORDS}';\n`
    + code.replace(/export const (\w+) = ('[^']*');/g, `export const $1 = ${isPersian} ? $2 : english.$1;`),
  'strings/base.js': (code) => code
    + overlay('lay(common,english.base.common);lay(toast,english.base.toast);lay(validation,english.base.validation);lay(state,english.base.state)'),
  'strings/index.js': (code) => code + overlay('lay(t,english.words)'),
  // Emptied, so React Aria's own English shows through.
  'strings/react-aria.js': (code) => code
    + overlay('for(const key of Object.keys(reactAria))delete reactAria[key];Object.assign(reactAria,english.reactAria)'),
};

/** Nasim's numbers, dates and words are Persian only; this lets them follow the page's language. */
export function nasimLanguage(): Plugin {
  const seen = new Set<string>();
  return {
    name: 'nasim-language',
    enforce: 'pre',
    transform(code, id) {
      const file = id.replaceAll('\\', '/').split('?')[0].split('/@nyxon/nasim/lib/')[1];
      if (!file?.endsWith('.js')) return null;
      let text = code
        .replace(/(['"])fa-IR-u-ca-persian\1/g, `(${isPersian}?'fa-IR-u-ca-persian':'en-GB')`)
        .replace(/(['"])fa-IR\1(?!\s*:)/g, `(${isPersian}?'fa-IR':'en-US')`)
        // JSX attributes come compiled, so a comma is a plain string or sits in a template.
        .replace(/'، '/g, `(${isPersian}?'، ':', ')`);
      if (/ToolbarMenus|UsageBar/.test(file)) text = text.replace(/(?<!')، (?!')/g, `\${${isPersian}?'، ':', '}`);
      if (MODULES[file]) {
        seen.add(file);
        text = MODULES[file](text);
      }
      return text === code ? null : { code: text, map: null };
    },
    buildEnd(error) {
      const missing = Object.keys(MODULES).filter((file) => !seen.has(file));
      if (!error && !this.meta.watchMode && missing.length) this.error(`Nasim no longer has ${missing.join(', ')}`);
    },
  };
}
