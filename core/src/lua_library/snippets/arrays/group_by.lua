-- tags: array, group, aggregate, key
-- desc: Group array elements by key function, return counts or groups

local function group_by(arr, key_fn)
    if not arr or type(arr) ~= "table" then
        return {}
    end
    local groups = {}
    for i = 1, #arr do
        local item = arr[i]
        local key = key_fn and key_fn(item) or tostring(item)
        if not groups[key] then
            groups[key] = {count = 0, items = {}}
        end
        groups[key].count = groups[key].count + 1
        table.insert(groups[key].items, item)
    end
    return groups
end

return group_by
