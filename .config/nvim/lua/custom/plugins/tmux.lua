-- Move and resize across nvim windows and tmux panes with the same keys.
-- tmux.conf sends C-hjkl and M-hjkl to nvim when nvim is in the pane.
vim.pack.add { 'https://github.com/aserowy/tmux.nvim' }

local tmux = require 'tmux'
tmux.setup {
  copy_sync = { enable = false },
  navigation = { enable_default_keybindings = false },
  resize = { enable_default_keybindings = false },
  swap = { enable_default_keybindings = false },
}

for key, dir in pairs { h = 'left', j = 'bottom', k = 'top', l = 'right' } do
  vim.keymap.set('n', '<C-' .. key .. '>', tmux['move_' .. dir], { desc = 'Move focus ' .. dir .. ' (tmux-aware)' })
  vim.keymap.set('n', '<A-' .. key .. '>', tmux['resize_' .. dir], { desc = 'Resize ' .. dir .. ' (tmux-aware)' })
end
