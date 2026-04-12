-- tags: utils, memoize, cache, performance
-- desc: Cache function results by first argument

local function memoize(fn)
    local cache = {}
    return function(arg)
        if cache[arg] ~= nil then
            return cache[arg]
        end
        local result = fn(arg)
        cache[arg] = result
        return result
    end
end

return memoize