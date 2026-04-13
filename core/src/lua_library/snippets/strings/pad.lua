-- tags: string, pad, left, right, align
-- desc: Pad string to target length with fill character

local function pad_left(str, len, char)
    char = char or " "
    while #str < len do
        str = char .. str
    end
    return str
end

local function pad_right(str, len, char)
    char = char or " "
    while #str < len do
        str = str .. char
    end
    return str
end

return { left = pad_left, right = pad_right }