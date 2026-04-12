-- tags: string, gsub, replace, all
-- desc: Replace all occurrences of pattern in string

local function gsub_all(str, pattern, replacement)
    if str == nil then
        return nil
    end
    return str:gsub(pattern, replacement)
end

return gsub_all
