-- tags: array, find, search
-- desc: Find first element matching predicate

local function find(arr, predicate)
    for i = 1, #arr do
        if predicate(arr[i], i) then
            return arr[i], i
        end
    end
    return nil, nil
end

return find
