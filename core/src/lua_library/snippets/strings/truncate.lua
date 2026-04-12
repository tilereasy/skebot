-- tags: string, truncate, ellipsis, shorten, limit
-- desc: Truncate string to max length with ellipsis

local function truncate(str, max_len, suffix)
    if not str then return "" end
    suffix = suffix or "..."
    if #str <= max_len then return str end
    return str:sub(1, max_len - #suffix) .. suffix
end

return truncate