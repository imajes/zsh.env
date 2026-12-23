# Starship renders a Git snapshot. ZLE owns the editable line and fading context.
# Loading twice must not wrap the same suggestion hooks recursively.
(( ${+functions[_zctx_start]} )) && return 0
typeset -g _zctx_last_directory=$PWD _zctx_git='' _zctx_row='' _zctx_buffer=''
typeset -gi _zctx_width=0 _zctx_editing=0 _zctx_fd=-1 _zctx_level=6
typeset -gF _zctx_last_edit=0
typeset -ga _zctx_ranges

_zctx_identity() {
  REPLY=''
  if (( $1 == 0 )); then
    REPLY='%B%F{red}root%f%b '
  elif [[ $2 != james ]]; then
    REPLY='%B%F{yellow}%n%f%b '
  fi
  [[ -z $SSH_CONNECTION ]] || REPLY+='%B%F{yellow}%m%f%b '
}

# Portable sessions and hosts without Starship keep a native prompt.
() {
  local REPLY
  _zctx_identity "$EUID" "$USERNAME"
  PROMPT=$REPLY'%F{cyan}%~%f %(?.%F{green}.%F{red})❯%f '
  RPROMPT=''
}
[[ ${ZSH_PORTABLE_MODE:-0} == 0 && $TERM != dumb ]] || return 0
(( $+commands[starship] )) || return 0
autoload -Uz is-at-least
is-at-least 5.9 && zmodload zsh/datetime zsh/zselect || return 0

_zctx_precmd() {
  # Ctrl-C may skip line-finish, unlike normal acceptance.
  _zctx_stop_timer
  _zctx_editing=0
  _zctx_buffer=''
  local REPLY
  _zctx_identity "$EUID" "$USERNAME"
  PROMPT=$REPLY'%(?.%F{green}.%F{red})❯%f '
  RPROMPT=''
  if [[ $_zctx_last_directory != "$PWD" ]]; then
    print -P -- '%F{cyan}%~%f'
    _zctx_last_directory=$PWD
  fi
  # Request plain Git text once per prompt. Never interpret it as prompt syntax.
  _zctx_git=$(STARSHIP_CONFIG="$ZDOTDIR/prompt/starship.toml" STARSHIP_SHELL='' \
    command starship prompt --terminal-width="$COLUMNS") || _zctx_git=''
  _zctx_git=${_zctx_git% }
  _zctx_width=0
}

# Cache display text and character offsets. Never evaluate a branch as shell code.
_zctx_layout() {
  emulate -L zsh
  _zctx_width=$COLUMNS
  local dir=${(%):-%~} clock=${(%):-%T} git=$_zctx_git
  local -i width=$(( COLUMNS - 1 )) used=${(m)#dir}
  # Keep one blank line inside POSTDISPLAY so it clears with the context.
  _zctx_row=$'\n\n'
  _zctx_ranges=($#_zctx_row)
  _zctx_row+=$dir
  _zctx_ranges+=($#_zctx_row)
  if [[ -n $git ]]; then
    if (( used + 2 + ${(m)#git} > width )); then
      _zctx_row+=$'\n'
      used=0
    else
      _zctx_row+='  '
      (( used += 2 ))
    fi
    _zctx_ranges+=($#_zctx_row)
    _zctx_row+=$git
    _zctx_ranges+=($#_zctx_row)
    (( used += ${(m)#git} ))
  fi
  if (( used + 2 + 5 > width )); then
    _zctx_row+=$'\n'
    used=0
  fi
  local -i space=$(( width - used - 5 ))
  (( space > 0 )) && _zctx_row+=${(l:$space:: :)''}
  _zctx_ranges+=($#_zctx_row)
  _zctx_row+=$clock
  _zctx_ranges+=($#_zctx_row)
}

# A terminal has no per-character alpha. Blend each colour toward the local
# dayfox/duskfox background, keeping 15% of its foreground at the dimmest step.
_zctx_palette() {
  emulate -L zsh
  local theme=$1 bg fg shade
  local -a colors
  if [[ $theme == dark ]]; then
    bg=0x232136
    colors=(0x99d1db 0xc4a7e7 0xaaa8bd)
  else
    bg=0xf6f2ee
    colors=(0x15798c 0x904c94 0x646d79)
  fi
  typeset -g _zctx_theme=$theme
  typeset -ga _zctx_colors=()
  local -i alpha shift channel value
  for alpha in 15 20 30 45 63 82 100; do
    for fg in $colors; do
      value=0
      for shift in 16 8 0; do
        channel=$(( (((fg >> shift) & 255) * alpha + ((bg >> shift) & 255) * (100-alpha) + 50) / 100 ))
        (( value = (value << 8) + channel ))
      done
      printf -v shade '#%06x' $value
      _zctx_colors+=($shade)
    done
  done
}

_zctx_strip_row() {
  if [[ -n $_zctx_row && $POSTDISPLAY == *"$_zctx_row" ]]; then
    POSTDISPLAY=${POSTDISPLAY%"$_zctx_row"}
  fi
  region_highlight=("${(@)region_highlight:#*memo=zctx-row}")
}

_zctx_paint() {
  local -i base=$(( $#BUFFER + $#POSTDISPLAY - $#_zctx_row )) i slot
  local theme=${LAB_TERMINAL_THEME:-light}
  [[ $_zctx_theme == "$theme" ]] || _zctx_palette "$theme"
  for (( i=1; i <= $#_zctx_ranges; i+=2 )); do
    slot=$(( i == 1 ? 1 : i == $#_zctx_ranges - 1 ? 3 : 2 ))
    local color=${_zctx_colors[_zctx_level*3+slot]}
    region_highlight+=("$((base+_zctx_ranges[i])) $((base+_zctx_ranges[i+1])) fg=$color memo=zctx-row")
  done
}

_zctx_stop_timer() {
  if (( _zctx_fd >= 0 )); then
    zle -F $_zctx_fd
    exec {_zctx_fd}<&-
    _zctx_fd=-1
  fi
}

# One temporary clock per typing burst. It has no terminal input and exits
# when the editor closes the pipe, including on Enter, cancel and idle.
_zctx_start_timer() {
  (( _zctx_fd < 0 )) || return 0
  exec {_zctx_fd}< <(
    while true; do
      zselect -t 5 || (( $? == 1 )) || break
      print -rn -- . || break
    done </dev/null
  )
  if ! zle -F -w $_zctx_fd _zctx_tick; then
    exec {_zctx_fd}<&-
    _zctx_fd=-1
  fi
}

_zctx_tick() {
  local tick
  if ! read -r -k 1 -u "$1" tick || (( ! _zctx_editing )); then
    _zctx_stop_timer
    return 0
  fi
  local -i previous=$_zctx_level
  if (( EPOCHREALTIME - _zctx_last_edit >= 0.85 )); then
    (( _zctx_level < 6 )) && (( ++_zctx_level ))
    (( _zctx_level < 6 )) || _zctx_stop_timer
  elif (( _zctx_level > 0 )); then
    (( _zctx_level-- ))
  fi
  if (( previous != _zctx_level )) && [[ $CONTEXT == start && $POSTDISPLAY == *"$_zctx_row" ]]; then
    region_highlight=("${(@)region_highlight:#*memo=zctx-row}")
    _zctx_paint
    zle -R
  fi
  return 0
}

_zctx_draw() {
  (( _zctx_editing )) && [[ $CONTEXT == start ]] || return 0
  _zctx_strip_row
  (( _zctx_width == COLUMNS )) || _zctx_layout
  if [[ $_zctx_buffer != "$BUFFER" ]]; then
    _zctx_buffer=$BUFFER
    _zctx_last_edit=$EPOCHREALTIME
    if [[ -z $BUFFER ]]; then
      _zctx_stop_timer
      _zctx_level=6
    elif (( ! PENDING && ! KEYS_QUEUED_COUNT )); then
      _zctx_start_timer
    fi
  fi
  POSTDISPLAY+=$_zctx_row
  _zctx_paint
}

# Autosuggestions uses POSTDISPLAY as its acceptance buffer. Its widgets reset
# highlighting before reading it and apply highlighting before asynchronous redraws.
if (( $+functions[_zsh_autosuggest_accept] )); then
  # Never offer the display row as command text with an unfamiliar plugin version.
  for _zctx_action in accept partial_accept execute; do
    if [[ ${functions[_zsh_autosuggest_widget_$_zctx_action]} != *_zsh_autosuggest_highlight_reset*_zsh_autosuggest_${_zctx_action}* ]]; then
      print -ru2 -- 'Using the native prompt because the autosuggestion widgets changed.'
      return 0
    fi
  done
  unset _zctx_action
  functions -c _zsh_autosuggest_highlight_reset _zctx_suggest_reset || return 0
  functions -c _zsh_autosuggest_highlight_apply _zctx_suggest_apply || return 0
  _zsh_autosuggest_highlight_reset() {
    _zctx_strip_row
    _zctx_suggest_reset
  }
  _zsh_autosuggest_highlight_apply() {
    _zctx_suggest_apply
    _zctx_draw
  }
fi

_zctx_start() {
  [[ $CONTEXT == start ]] || return 0
  _zctx_editing=1
  _zctx_level=6
  _zctx_buffer=$BUFFER
  _zctx_draw
}

_zctx_finish() {
  _zctx_editing=0
  _zctx_buffer=''
  _zctx_stop_timer
  _zctx_strip_row
}

# Ctrl-C can bypass line-finish. Clear the display before zsh moves past it,
# then propagate the interrupt normally. Respect existing signal handlers.
_zctx_cancel() {
  _zctx_finish
  zle -R
}

() {
  [[ -o interactive ]] && (( ! $+functions[TRAPINT] )) || return 0
  local handler
  trap | while IFS= read -r handler; do
    [[ $handler == *' INT' ]] && return 0
  done
  zle -N _zctx_cancel
  TRAPINT() {
    if (( _zctx_editing )) && zle; then
      zle _zctx_cancel
    fi
    return $(( 128 + $1 ))
  }
}

autoload -Uz add-zsh-hook add-zle-hook-widget
zle -N _zctx_tick
add-zsh-hook precmd _zctx_precmd
add-zle-hook-widget line-init _zctx_start
add-zle-hook-widget line-pre-redraw _zctx_draw
add-zle-hook-widget line-finish _zctx_finish
