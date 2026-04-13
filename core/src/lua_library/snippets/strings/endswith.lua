-- tags: string, endswith, suffix, check
-- desc: Check if string ends with suffix

local function endswith(str, suffix)
    if str == nil or suffix == nil then
        return false
    end
    if #suffix > #str then
        return false
    end
    return str:sub(-#suffix) == suffix
end

return endswith
