-- File explorer. Same setup as the LazyVim config, without LazyVim and Snacks.
vim.pack.add {
  { src = 'https://github.com/nvim-neo-tree/neo-tree.nvim', version = vim.version.range '*' },
  'https://github.com/nvim-lua/plenary.nvim',
  'https://github.com/MunifTanjim/nui.nvim',
}

local command = require 'neo-tree.command'

vim.keymap.set('n', '<leader>e', function() command.execute { toggle = true, dir = vim.uv.cwd() } end, { desc = 'File [E]xplorer' })

-- Start with the explorer closed. `nvim <dir>` changes to <dir> and opens an empty buffer.
-- netrw is off, so no plugin takes the directory buffer.
vim.g.loaded_netrw = 1
vim.g.loaded_netrwPlugin = 1
vim.api.nvim_create_autocmd('VimEnter', {
  callback = function()
    local dir = vim.fn.argv(0)
    if vim.fn.argc() ~= 1 or vim.fn.isdirectory(dir) == 0 then return end
    vim.cmd.cd(vim.fn.fnameescape(dir))
    local dir_buf = vim.api.nvim_get_current_buf()
    vim.cmd.enew()
    vim.api.nvim_buf_delete(dir_buf, { force = true })
  end,
})

require('neo-tree').setup {
  sources = { 'filesystem', 'buffers', 'git_status' },
  open_files_do_not_replace_types = { 'terminal', 'trouble', 'qf', 'Outline' },
  add_blank_line_at_top = false,
  hide_root_node = false,
  filesystem = {
    hijack_netrw_behavior = 'disabled',
    bind_to_cwd = false,
    follow_current_file = { enabled = true },
    use_libuv_file_watcher = true,
    filtered_items = {
      visible = false,
      hide_dotfiles = true,
      hide_gitignored = true,
      hide_hidden = true,
    },
  },
  window = {
    position = 'right',
    mappings = {
      ['l'] = 'open',
      ['h'] = 'close_node',
      ['<space>'] = 'none',
      ['H'] = 'toggle_hidden',
      ['Y'] = {
        function(state) vim.fn.setreg('+', state.tree:get_node():get_id(), 'c') end,
        desc = 'Copy Path to Clipboard',
      },
      ['O'] = {
        function(state) vim.ui.open(state.tree:get_node().path) end,
        desc = 'Open with System Application',
      },
      ['P'] = { 'toggle_preview', config = { use_float = true, title = 'Preview' } },
    },
  },
  default_component_configs = {
    -- No expanders: the folder icons show open/closed
    indent = { with_expanders = false },
    icon = {
      folder_closed = '\u{e5ff}', -- nf-custom-folder
      folder_open = '\u{e5fe}', -- nf-custom-folder_open
      folder_empty = '\u{f070c}', -- nf-md-folder_outline
      folder_empty_open = '\u{f070c}',
      default = '✱',
      -- Same icon for all files: a heavy asterisk (U+2731), plain Unicode, in the normal text color
      provider = function(icon, node)
        if node.type == 'file' then
          icon.text = '✱'
          icon.highlight = 'NeoTreeFileName'
        end
      end,
    },
    git_status = {
      symbols = {
        added = '✚',
        deleted = '✖',
        modified = '',
        renamed = '󰁕',
        untracked = 'U',
        ignored = 'I',
        unstaged = 'M',
        staged = 'S',
        conflict = 'C',
      },
    },
  },
}
