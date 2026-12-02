# The FetchContent dependencies that the CMake files given as arguments declare, for build.sh to
# compare with upstream.env. One line per FetchContent_Declare():
#
#   <name, lower case> <GIT_REPOSITORY or -> <GIT_TAG or -> <URL or ->
#
# A ${VAR} in a value is replaced by what a set(VAR "value" ...) in the same files gives it (cpptrace
# takes libdwarf's repository and tag, and zstd's URL, from such cache variables); one that no file
# sets is printed as UNRESOLVED:VAR, which matches no pin. Comments are dropped first. POSIX awk
# (Debian's default is mawk): no capture groups, no gensub.
#
#   awk -f fetchcontent-declared.awk FILE... | sort -u
{
	line = $0
	sub(/#.*/, "", line)
	text = text " " line
}

function resolve(v,    name) {
	gsub(/"/, "", v)
	while (match(v, /\$\{[A-Za-z0-9_]+\}/)) {
		name = substr(v, RSTART + 2, RLENGTH - 3)
		v = substr(v, 1, RSTART - 1) ((name in vars) ? vars[name] : "UNRESOLVED:" name) substr(v, RSTART + RLENGTH)
	}
	return v
}

END {
	# set(NAME "value" ...): the first one of each name wins
	rest = text
	while (match(rest, /set\([ \t]*[A-Za-z0-9_]+[ \t]+"[^"]*"/)) {
		s = substr(rest, RSTART + 4, RLENGTH - 4)
		rest = substr(rest, RSTART + RLENGTH)
		sub(/^[ \t]+/, "", s)
		n = s
		sub(/[ \t].*$/, "", n)
		v = s
		sub(/^[^"]*"/, "", v)
		sub(/"$/, "", v)
		if (!(n in vars))
			vars[n] = v
	}
	rest = text
	while (match(rest, /FetchContent_Declare[ \t]*\([^)]*\)/)) {
		d = substr(rest, RSTART, RLENGTH)
		rest = substr(rest, RSTART + RLENGTH)
		sub(/^FetchContent_Declare[ \t]*\(/, "", d)
		sub(/\)$/, "", d)
		k = split(d, t, /[ \t]+/)
		name = ""
		repo = "-"
		tag = "-"
		url = "-"
		for (i = 1; i <= k; i++) {
			if (t[i] == "")
				continue
			if (name == "") {
				name = tolower(resolve(t[i]))
				continue
			}
			if (t[i] == "GIT_REPOSITORY" && i < k)
				repo = resolve(t[++i])
			else if (t[i] == "GIT_TAG" && i < k)
				tag = resolve(t[++i])
			else if (t[i] == "URL" && i < k)
				url = resolve(t[++i])
		}
		if (name != "")
			print name, repo, tag, url
	}
}
