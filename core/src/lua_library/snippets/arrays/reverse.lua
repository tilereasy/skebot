-- tags: array, reverse, flip, order
-- desc: Reverse array order returning new array

local function reverse(arr)
    local result = {}
    for i = #arr, 1, -1 do
        result[#result + 1] = arr[i]
    end
    return result
end

return reverse