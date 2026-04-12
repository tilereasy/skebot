-- tags: array, last, element, access
-- desc: Get the last element of an array safely

local function last_element(arr)
    if not arr or type(arr) ~= "table" or #arr == 0 then
        return nil
    end
    return arr[#arr]
end

return last_element
