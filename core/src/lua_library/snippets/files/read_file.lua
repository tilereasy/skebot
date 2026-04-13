-- tags: file, read, io, load, text
-- desc: Read entire file contents as string, returns nil + error on failure

local function read_file(path)
    local f, err = io.open(path, "r")
    if not f then
        return nil, err
    end
    local content = f:read("*a")
    f:close()
    return content, nil
end

return read_file
