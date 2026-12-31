# A command in a guide writes "${NAME}:path", never $NAME:path. zsh, the macOS default shell, reads the colon as a modifier:
# $SHA:app/x.py becomes another path and $SHA:src/x.py stops with "bad substitution".
re='\$[A-Za-z_][A-Za-z0-9_]*:[A-Za-z<.]'
printf '%s\n' 'git show $SHA:src/x.py' | grep -qE "$re" || { echo "FAIL  the pattern misses a bad line"; exit 1; }
printf '%s\n' 'git show "${SHA}:src/x.py"' | grep -qE "$re" && { echo "FAIL  the pattern hits a good line"; exit 1; }
r=0; git grep -nE "$re" -- '*.md' ':!CHANGELOG.md' ':!changelog.d' || r=$?  # 0 = a bad line, 1 = none, more = git could not look
[ "$r" = 1 ] || { echo 'FAIL  write "${NAME}:path" in the lines above (GraphQL: $name: Type, PowerShell: ${env:PATH}); none above: git could not search here'; exit 1; }
echo "PASS  no guide has a command that zsh misreads"
