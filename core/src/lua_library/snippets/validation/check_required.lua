-- tags: validate, required, fields, missing
-- desc: Check that table contains all required keys, returns missing list

local function check_required(tbl, required_keys)
    local missing = {}
    for _, key in ipairs(required_keys) do
        if tbl[key] == nil then
            missing[#missing + 1] = key
        end
    end
    if #missing > 0 then
        return false, missing
    end
    return true, {}
end

return check_required
