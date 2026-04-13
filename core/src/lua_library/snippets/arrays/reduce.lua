-- tags: array, reduce, aggregate, fold
-- desc: Reduce array to single value with accumulator

local function reduce(arr, fn, initial)
    local acc = initial
    local start = 1
    if acc == nil then
        acc = arr[1]
        start = 2
    end
    for i = start, #arr do
        acc = fn(acc, arr[i], i)
    end
    return acc
end

return reduce
