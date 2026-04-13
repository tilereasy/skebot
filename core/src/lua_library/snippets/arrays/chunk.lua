-- tags: array, chunk, split, batch, partition
-- desc: Split array into chunks of given size

local function chunk(arr, size)
    if size <= 0 then return {} end
    local result = {}
    for i = 1, #arr, size do
        local c = {}
        for j = i, math.min(i + size - 1, #arr) do
            c[#c + 1] = arr[j]
        end
        result[#result + 1] = c
    end
    return result
end

return chunk