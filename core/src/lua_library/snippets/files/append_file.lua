-- tags: file, append, io, write, log
-- desc: Append string to end of file

local function append_file(path, content)
    local f, err = io.open(path, "a")
    if not f then
        return false, err
    end
    f:write(content)
    f:close()
    return true, nil
end

return append_file