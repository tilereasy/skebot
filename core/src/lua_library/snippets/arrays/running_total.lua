-- tags: array, running, total, cumulative, sum
-- desc: Calculate cumulative sum (running total) for numeric array

local function running_total(arr)
    if not arr or type(arr) ~= "table" then
        return {}
    end
    local result = {}
    local total = 0
    for i = 1, #arr do
        local v = arr[i]
        if type(v) == "number" then
            total = total + v
        end
        result[i] = total
    end
    return result
end

return running_total
