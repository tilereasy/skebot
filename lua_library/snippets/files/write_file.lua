-- tags: file, write, io, save, text
-- desc: Write string content to file, returns true/false + error

local function write_file(path, content)
    local f, err = io.open(path, "w")
    if not f then
        return false, err
    end
    f:write(content)
    f:close()
    return true, nil
end

return write_file
