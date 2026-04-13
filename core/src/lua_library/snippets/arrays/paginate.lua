-- tags: array, paginate, chunk, slice
-- desc: Split array into pages of specified size

local function paginate(arr, page_size)
    if not arr or type(arr) ~= "table" then
        return {}
    end
    page_size = page_size or 10
    if page_size <= 0 then
        page_size = 10
    end
    
    local pages = {}
    local current_page = {}
    
    for i = 1, #arr do
        table.insert(current_page, arr[i])
        if #current_page >= page_size then
            table.insert(pages, current_page)
            current_page = {}
        end
    end
    
    if #current_page > 0 then
        table.insert(pages, current_page)
    end
    
    return pages
end

return paginate
