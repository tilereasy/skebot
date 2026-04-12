-- tags: string, trim, whitespace, clean
-- desc: Remove leading and trailing whitespace from string

local function trim(str)
    if not str then return "" end
    return str:match("^%s*(.-)%s*$") or ""
end

local function ltrim(str)
    if not str then return "" end
    return str:match("^%s*(.*)$") or ""
end

local function rtrim(str)
    if not str then return "" end
    return str:match("^(.-)%s*$") or ""
end

return {
    trim = trim,
    ltrim = ltrim,
    rtrim = rtrim,
}
