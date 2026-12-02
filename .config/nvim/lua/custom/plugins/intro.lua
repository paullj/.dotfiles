-- Plain text start screen in place of the stock :intro. Only for `nvim` with no file.
-- The text is virtual (not in the buffer). It goes away when you type or leave the buffer.
-- The "n" from the larry3d "neovim" header of the old config (snacks dashboard).
local art = {
  [[ ___     ]],
  [[/' _ `\  ]],
  [[/\ \/\ \ ]],
  [[\ \_\ \_\]],
  [[ \/_/\/_/]],
}
local version = 'nvim ' .. tostring(vim.version())

vim.opt.shortmess:append 'I' -- no stock intro

local ns = vim.api.nvim_create_namespace 'intro'

-- Comment color without italic. Italic slashes do not line up in ASCII art.
local function set_hl() vim.api.nvim_set_hl(0, 'IntroArt', { fg = vim.api.nvim_get_hl(0, { name = 'Comment', link = false }).fg }) end
set_hl()
vim.api.nvim_create_autocmd('ColorScheme', { callback = set_hl })

vim.api.nvim_create_autocmd('VimEnter', {
  once = true,
  callback = function()
    local buf, win = vim.api.nvim_get_current_buf(), vim.api.nvim_get_current_win()
    if vim.fn.argc() > 0 or vim.api.nvim_buf_line_count(buf) > 1 or vim.api.nvim_buf_get_lines(buf, 0, 1, false)[1] ~= '' then return end

    local info = vim.fn.getwininfo(win)[1]
    local width = info.width - info.textoff
    local function centered(text, text_width) return string.rep(' ', math.floor((width - text_width) / 2)) .. text end
    local art_width = 0
    for _, l in ipairs(art) do
      art_width = math.max(art_width, vim.fn.strdisplaywidth(l))
    end

    local virt = {}
    for _ = 1, math.floor((info.height - #art - 2) / 2) - 1 do
      table.insert(virt, { { '' } })
    end
    for _, l in ipairs(art) do -- one pad for the whole block, so the lines stay aligned
      table.insert(virt, { { centered(l, art_width), 'IntroArt' } })
    end
    table.insert(virt, { { '' } })
    table.insert(virt, { { centered(version, #version), 'IntroArt' } })
    vim.api.nvim_buf_set_extmark(buf, ns, 0, 0, { virt_lines = virt })

    vim.api.nvim_create_autocmd({ 'TextChanged', 'TextChangedI', 'InsertEnter', 'BufLeave' }, {
      buffer = buf,
      once = true,
      callback = function() vim.api.nvim_buf_clear_namespace(buf, ns, 0, -1) end,
    })
  end,
})
