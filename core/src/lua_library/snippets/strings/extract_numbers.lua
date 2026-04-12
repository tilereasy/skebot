-- tags: string, extract, numbers, parse
-- desc: Extract all numbers from string and return as array

local function extract_numbers(str)
    if not str or type(str) ~= "string" then
        return {}
    end
    local numbers = {}
    for num in str:gmatch("%-?%d+%.?%d*") do
        numbers[#numbers + 1] = tonumber(num)
    end
    return numbers
end

return extract_numbers
