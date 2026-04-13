-- tags: wf, array, new, utils, mws
-- desc: Create new array via _utils.array.new and fill with values

local function new_array(values)
    local arr = {}
    -- If _utils.array.new() is available, use it
    if _utils and _utils.array and _utils.array.new then
        arr = _utils.array.new()
    end
    
    if values and type(values) == "table" then
        for i = 1, #values do
            arr[i] = values[i]
        end
    end
    
    -- Mark as array if function available
    if _utils and _utils.array and _utils.array.markAsArray then
        _utils.array.markAsArray(arr)
    end
    
    return arr
end

return new_array
