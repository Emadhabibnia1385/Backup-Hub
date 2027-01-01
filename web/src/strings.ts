import { language } from './language';
import { en } from './words/en';
import { fa } from './words/fa';

/** The shape of the Persian words with any text in it: a language that misses one does not compile. */
type Words<T> = T extends (...values: infer V) => string ? (...values: V) => string
  : T extends string ? string
  : { readonly [K in keyof T]: Words<T[K]> };
export type Strings = Words<typeof fa>;

/** Every word on screen. Nothing else in the panel holds text. */
export const t: Strings = language === 'fa' ? fa : en;
