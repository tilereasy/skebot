-- tags: string, slug, url, clean, normalize
-- desc: Convert string to URL-safe slug

local function slugify(str)
    if not str then return "" end
    local s = str:lower()
    s = s:gsub("[^%w%s-]", "")
    s = s:gsub("%s+", "-")
    s = s:gsub("%-+", "-")
    s = s:match("^%-*(.-)%-*$") or ""
    return s
end

return slugify