-- tags: validate, array, numbers, check
-- desc: Check if all elements in array are numbers

local function all_numbers(arr)
    if not arr or type(arr) ~= "table" then
        return false
    end
    for i = 1, #arr do
        if type(arr[i]) ~= "number" then
            return false
        end
    end
    return true
end

return all_numbers
