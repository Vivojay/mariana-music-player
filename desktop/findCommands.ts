export const isInlineFind = (line:string) => /^\s*(?:[./]?(?:r|l)?f(?:ind)?|\.(?:r|l)?f(?:ind)?\d+)\s/i.test(line)
export const isNumberCommand = (line:string) => /^\s*\.\d+\s*$/.test(line)
