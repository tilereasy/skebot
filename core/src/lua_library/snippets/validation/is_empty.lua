-- tags: validate, empty, table, array
-- desc: Check if table or array is empty

local function is_empty(tbl)
    if tbl == nil or type(tbl) ~= "table" then
        return true
    end
    return next(tbl) == nil
end

return is_empty
