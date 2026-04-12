-- tags: utils, memoize, cache, pattern
-- desc: Memoize function results for performance

local function memoize(fn)
    if type(fn) ~= "function" then
        return nil
    end
    local cache = {}
    return function(...)
        local key = table.concat({...}, "\0")
        if cache[key] == nil then
            cache[key] = fn(...)
        end
        return cache[key]
    end
end

return memoize
