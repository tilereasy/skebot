-- tags: array, search, binary, sorted
-- desc: Binary search on sorted array (ascending)

local function binary_search(arr, value)
    if not arr or type(arr) ~= "table" or #arr == 0 then
        return nil
    end
    local left, right = 1, #arr
    while left <= right do
        local mid = math.floor((left + right) / 2)
        if arr[mid] == value then
            return mid
        elseif arr[mid] < value then
            left = mid + 1
        else
            right = mid - 1
        end
    end
    return nil
end

return binary_search
