-- tags: array, flatten, nested, recursive
-- desc: Flatten nested arrays into single-level array

local function flatten(arr, result)
    result = result or {}
    for i = 1, #arr do
        if type(arr[i]) == "table" then
            flatten(arr[i], result)
        else
            result[#result + 1] = arr[i]
        end
    end
    return result
end

return flatten