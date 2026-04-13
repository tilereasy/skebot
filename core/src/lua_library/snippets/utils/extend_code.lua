-- tags: utils, extend, compose, pattern
-- desc: Extend existing computation with additional transformation

local function extend_code(base_fn, extend_fn)
    if type(base_fn) ~= "function" or type(extend_fn) ~= "function" then
        return nil
    end
    
    return function(...)
        local base_result = base_fn(...)
        return extend_fn(base_result)
    end
end

return extend_code
