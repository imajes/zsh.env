# ============================================================================
#  Zsh setup using $ZDOTDIR/shell_customizations.d/ (ordered, modular)
# ============================================================================

# zmodload zsh/zprof

# ---------------------------------------------------------------------------
#  .zshrc  (skeletal — Zim pre-init, then load customizations from directory)
# ---------------------------------------------------------------------------

# Powerlevel10k instant prompt (must be top-of-file)
if [[ -r "${XDG_CACHE_HOME:-$HOME/.cache}/p10k-instant-prompt-${(%):-%n}.zsh" ]]; then
  source "${XDG_CACHE_HOME:-$HOME/.cache}/p10k-instant-prompt-${(%):-%n}.zsh"
fi
source "$ZDOTDIR/shell_customizations.d/03-terminal.zsh"
[[ -f ${ZDOTDIR:-$HOME}/.p10k.zsh ]] && source ${ZDOTDIR:-$HOME}/.p10k.zsh

# Executable discovery and fpath must precede Zim's conditional modules/compinit.
source "$ZDOTDIR/shell_customizations.d/01-path.zsh"
source "$ZDOTDIR/shell_customizations.d/00-utils.zsh"

# Let ZLE call each keypad hook once. Zim input skips its legacy wrappers
# when these functions exist; wrapping an existing ZLE dispatcher would recurse.
if [[ -o interactive && $TERM != dumb ]] && zmodload zsh/terminfo && zmodload zsh/zle &&
   (( ${+terminfo[smkx]} && ${+terminfo[rmkx]} &&
      ! ${+functions[_start_application_mode]} && ! ${+functions[_stop_application_mode]} )); then
  _start_application_mode() { echoti smkx }
  _stop_application_mode() { echoti rmkx }
  autoload -Uz add-zle-hook-widget
  add-zle-hook-widget line-init _start_application_mode
  add-zle-hook-widget line-finish _stop_application_mode
fi

# -------------------- Zim bootstrap --------------------
ZIM_HOME=${ZDOTDIR:-$HOME}/.zim
if [[ ! -e $ZIM_HOME/zimfw.zsh ]]; then
  if (( $+commands[curl] )); then
    curl -fsSL --create-dirs -o $ZIM_HOME/zimfw.zsh \
      https://github.com/zimfw/zimfw/releases/latest/download/zimfw.zsh
  else
    mkdir -p $ZIM_HOME && wget -nv -O $ZIM_HOME/zimfw.zsh \
      https://github.com/zimfw/zimfw/releases/latest/download/zimfw.zsh
  fi
fi
if [[ ! $ZIM_HOME/init.zsh -nt ${ZDOTDIR:-$HOME}/.zimrc ]]; then
  source $ZIM_HOME/zimfw.zsh init -q
fi

# ---------------------------------------------------------------------
# Zim configuration   — cheatsheet: https://zimfw.sh/docs/cheatsheet/
# ---------------------------------------------------------------------

# Use degit instead of git as the default tool to install and update modules.
zstyle ':zim:zmodule' use 'degit'

# --------------------
# Module configuration (MUST be set before init)
# --------------------

# git
# Set a custom prefix for the generated aliases. The default prefix is 'G'.
# zstyle ':zim:git' aliases-prefix 'g'

# input
# Append `../` to your input for each `.` you type after an initial `..`
zstyle ':zim:input' double-dot-expand yes

# termtitle
# Zim expands the directory depth at each prompt. %~ keeps filenames literal.
# SSH sessions may lack TERM_PROGRAM, so they select the compact format directly.
if [[ $TERM_PROGRAM == rex || -n $SSH_CONNECTION ]]; then
  typeset -gA _tab_depth=(src 2 lib 2 bin 2 docs 2 test 2 tests 2 config 2 logs 2 scripts 2)
  _tab_prefix=''
  if [[ -n $SSH_CONNECTION ]]; then
    case $USER in
      james) _tab_prefix='%m:' ;;
      root)  _tab_prefix='#%m:' ;;
      *)     _tab_prefix='%n@%m:' ;;
    esac
  fi
  # Keep the host and project visible when zsh truncates the right edge.
  zstyle ':zim:termtitle' format '%20>…>'"$_tab_prefix"'%${_tab_depth[${PWD:t}]:-1}~%>>'
  unset _tab_prefix
else
  zstyle ':zim:termtitle' format '%n@%m: %~'
fi

# zim-z data location
ZSHZ_DATA=${ZDOTDIR:-$HOME}/.zshz-data

# zsh-autosuggestions
# Disable automatic widget re-binding on each precmd. This can be set when
# zsh-users/zsh-autosuggestions is the last module in your ~/.zimrc.
export ZSH_AUTOSUGGEST_MANUAL_REBIND=1

# zsh-syntax-highlighting
# Set what highlighters will be used.
# Docs: https://github.com/zsh-users/zsh-syntax-highlighting/blob/master/docs/highlighters.md
if (( ZSH_PORTABLE_MODE )); then
  ZSH_HIGHLIGHT_HIGHLIGHTERS=()
else
  ZSH_HIGHLIGHT_HIGHLIGHTERS=(main brackets cursor root)
fi

# Customize the main highlighter styles.
# Docs: https://github.com/zsh-users/zsh-syntax-highlighting/blob/master/docs/highlighters/main.md#how-to-tweak-it
typeset -A ZSH_HIGHLIGHT_STYLES
ZSH_HIGHLIGHT_STYLES[comment]='fg=242'

# Notification contents omit command arguments by default.
: ${AUTO_NOTIFY_TITLE:=Command completed}
: ${AUTO_NOTIFY_BODY:=Elapsed: %elapsed seconds; exit: %exit_code}

# Initialize modules (must come AFTER the zstyles above)
source $ZIM_HOME/init.zsh

# export DEBUG_ZDOT=true
# source $ZDOTDIR/shell_customizations.d/00-utils.zsh

# -------------------- Load customizations (ordered) ------------------
# Files are sourced in lexicographic order. Set DEBUG_ZDOT=1 to echo loads.

if [[ -d $ZDOTDIR/shell_customizations.d ]]; then
  for f in $ZDOTDIR/shell_customizations.d/(*.zsh)(Non); do
    [[ ${f:t} == (00-utils|01-path|03-terminal).zsh ]] && continue
    (( ${+DEBUG_ZDOT} )) && echo "sourcing $f" >&2
    source "$f"
  done
fi
# Host-specific overrides (not under VC)
[[ -f $HOME/.env_local ]] && source $HOME/.env_local

# print -rl -- "DEFINITELY AT THE END OF THE ZSH, HANDING BACK CONTROL...."
# zprof

#  vim: set ft=zsh ts=2 sw=2 tw=0 et :
