-- tags: array, skip, nil, iterate, clean
-- desc: Iterate array skipping nil values safely

local function skip_nil_iterate(arr, callback)
    if not arr or type(arr) ~= "table" then
        return
    end
    for i = 1, #arr do
        local v = arr[i]
        if v ~= nil then
            callback(v, i)
        end
    end
end

return skip_nil_iterate
