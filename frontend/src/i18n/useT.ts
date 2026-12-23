import { createContext, useContext } from 'react'
import { STRINGS, type Lang, type StringKey } from './strings'

export const LangContext = createContext<Lang>('en')

/** The translate function for the current language. */
export function useT(): (key: StringKey) => string {
  const lang = useContext(LangContext)
  return (key) => STRINGS[lang][key] ?? STRINGS.en[key]
}
