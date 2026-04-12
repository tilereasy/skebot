-- tags: array, filter, nil, clean
-- desc: Remove nil and empty string values from array

local function remove_nil(arr)
    if not arr or type(arr) ~= "table" then
        return {}
    end
    local result = {}
    for i = 1, #arr do
        local v = arr[i]
        if v ~= nil and v ~= "" then
            result[#result + 1] = v
        end
    end
    return result
end

return remove_nil
