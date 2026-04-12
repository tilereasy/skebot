-- tags: string, startswith, prefix, check
-- desc: Check if string starts with prefix

local function startswith(str, prefix)
    if str == nil or prefix == nil then
        return false
    end
    return str:sub(1, #prefix) == prefix
end

return startswith
