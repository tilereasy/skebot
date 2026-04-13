-- tags: file, exists, check, io, path
-- desc: Check if file exists and is readable

local function file_exists(path)
    local f = io.open(path, "r")
    if f then
        f:close()
        return true
    end
    return false
end

return file_exists
