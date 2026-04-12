-- tags: file, csv, parse, read, data
-- desc: Parse simple CSV file into array of row arrays

local function read_csv(path, sep)
    sep = sep or ","
    local rows = {}
    local f, err = io.open(path, "r")
    if not f then return nil, err end
    for line in f:lines() do
        local row = {}
        for field in line:gmatch("([^" .. sep .. "]+)") do
            row[#row + 1] = field:match("^%s*(.-)%s*$")
        end
        rows[#rows + 1] = row
    end
    f:close()
    return rows, nil
end

return read_csv