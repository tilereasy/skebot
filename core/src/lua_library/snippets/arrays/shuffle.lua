-- tags: array, shuffle, random, fisher-yates
-- desc: Fisher-Yates shuffle algorithm for randomizing array

local function shuffle(arr)
    if not arr or type(arr) ~= "table" then
        return nil
    end
    local result = {}
    for i = 1, #arr do
        result[i] = arr[i]
    end
    for i = #result, 2, -1 do
        local j = math.random(i)
        result[i], result[j] = result[j], result[i]
    end
    return result
end

return shuffle
