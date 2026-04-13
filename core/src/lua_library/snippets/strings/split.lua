-- tags: string, split, parse, delimiter
-- desc: Split string by delimiter into array of parts

local function split(str, sep)
    if not str or str == "" then
        return {}
    end
    sep = sep or ","
    local result = {}
    local pattern = "([^" .. sep .. "]+)"
    for match in str:gmatch(pattern) do
        result[#result + 1] = match
    end
    return result
end

return split
