-- tags: string, join, array, concat
-- desc: Join array elements with separator

local function join(arr, separator)
    separator = separator or ","
    if not arr or type(arr) ~= "table" then
        return ""
    end
    local parts = {}
    for i = 1, #arr do
        parts[i] = tostring(arr[i])
    end
    return table.concat(parts, separator)
end

return join
