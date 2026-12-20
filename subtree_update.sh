#!/bin/bash
set -e

if [ $# -ne 0 ] && [ $# -ne 4 ] && [ $# -ne 5 ]; then
    echo "Usage: $0 [cmdstan_ref stan_ref math_ref torsten_math_ref [stanc3_ref]]" >&2
    exit 2
fi
for ((i = 1; i <= $#; i++)); do
    if [ -z "${!i}" ]; then
        echo "Empty revision at argument $i" >&2
        exit 2
    fi
done

# Do not discard tracked edits or include unrelated staged work in the commits.
git diff --quiet
git diff --cached --quiet

add_component() {
    local remote=$1 prefix=$2 ref=$3
    echo "Adding $remote at $ref"
    git subtree add --prefix="$prefix" --squash "$remote" "$ref"
}

# Each parent supplies a placeholder at the next component's destination.
replace_nested_component() {
    local remote=$1 prefix=$2
    git rm -r "$prefix"
    git commit -m "rm $remote"
    add_component "$@"
}

stan=cmdstan/stan
math=$stan/lib/stan_math
torsten_math=$math/stan/math/torsten

# Only remove tracked files. Git will stop if an untracked file blocks an import.
echo "Removing previous components"
git rm -r "$torsten_math" "$math" "$stan" cmdstan stanc3
git commit -m "rm previous container"

default_branch=torsten-develop
add_component cmdstan cmdstan "${1-$default_branch}"
replace_nested_component stan "$stan" "${2-$default_branch}"
replace_nested_component math "$math" "${3-$default_branch}"
replace_nested_component torsten_math "$torsten_math" "${4-develop}"
add_component stanc3 stanc3 "${5-$default_branch}"
