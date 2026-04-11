-- tags: utils, table, safe, nested, get
-- desc: Safe nested table access without errors on nil keys

local function safe_get(tbl, ...)
    local current = tbl
    for _, key in ipairs({...}) do
        if type(current) ~= "table" then
            return nil
        end
        current = current[key]
    end
    return current
end

local function safe_set(tbl, value, ...)
    local keys = {...}
    local current = tbl
    for i = 1, #keys - 1 do
        local key = keys[i]
        if type(current[key]) ~= "table" then
            current[key] = {}
        end
        current = current[key]
    end
    current[keys[#keys]] = value
end

return {
    get = safe_get,
    set = safe_set,
}
