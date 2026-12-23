# Resolve a standard Homebrew checkout without starting brew in every shell.
# Follow bin/brew symlinks (including Intel macOS). Keep wrappers working.
if (( $+commands[brew] )); then
  unset HB_CNF_HANDLER
  () {
    local repo=${commands[brew]:A:h:h}
    if [[ ! -f $repo/Library/Homebrew/brew.sh ]]; then
      repo=$(command brew --repository) || return
    fi
    [[ $repo == /* ]] || return
    HB_CNF_HANDLER="$repo/Library/Taps/homebrew/homebrew-command-not-found/handler.sh"
  }
  [[ -n ${HB_CNF_HANDLER-} && -r $HB_CNF_HANDLER ]] && source "$HB_CNF_HANDLER"
fi
