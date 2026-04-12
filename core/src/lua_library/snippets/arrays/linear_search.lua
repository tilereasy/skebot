-- tags: array, search, linear, index
-- desc: Linear search returning index of first match

local function linear_search(arr, value)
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

return linear_search
