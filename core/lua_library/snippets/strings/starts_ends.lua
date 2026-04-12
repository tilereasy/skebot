-- tags: string, starts, ends, prefix, suffix
-- desc: Check if string starts or ends with given substring

local function starts_with(str, prefix)
    return str:sub(1, #prefix) == prefix
end

local function ends_with(str, suffix)
    return str:sub(-#suffix) == suffix
end

return { starts_with = starts_with, ends_with = ends_with }