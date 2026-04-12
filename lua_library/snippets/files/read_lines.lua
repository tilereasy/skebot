-- tags: file, lines, read, io, iterate
-- desc: Read file as array of lines, trimming trailing newlines

local function read_lines(path)
    local lines = {}
    local f, err = io.open(path, "r")
    if not f then
        return nil, err
    end
    for line in f:lines() do
        lines[#lines + 1] = line
    end
    f:close()
    return lines, nil
end

return read_lines
