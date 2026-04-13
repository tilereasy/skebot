-- tags: array, index, search, linear
-- desc: Find index of value in array (linear search)

local function index_of(arr, value)
    if not arr or type(arr) ~= "table" then
        return nil
    end
    for i = 1, #arr do
        if arr[i] == value then
            return i
        end
    end
    return nil
end

return index_of
