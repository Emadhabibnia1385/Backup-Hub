export type Language = 'en' | 'fa';

/** Kept on the device. The script in index.html reads the same key before the first paint. */
const KEY = 'hub-language';

/** Set before any module loads, so words and columns made at module level are already in it. */
export const language: Language = document.documentElement.lang === 'fa' ? 'fa' : 'en';
export const otherLanguage: Language = language === 'fa' ? 'en' : 'fa';

export function switchLanguage() {
  localStorage.setItem(KEY, otherLanguage);
  window.location.reload();
}
