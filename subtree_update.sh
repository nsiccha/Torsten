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
stanc3_branch=${5-torsten-develop}

# Do not discard tracked edits or include unrelated staged work in the commits.
git diff --quiet
git diff --cached --quiet

if [ $# -eq 0 ]
then
    cmdstan_branch="torsten-develop"
    stan_branch="torsten-develop"
    math_branch="torsten-develop"
    torsten_math_branch="develop"
else
    cmdstan_branch=$1
    stan_branch=$2
    math_branch=$3
    torsten_math_branch=$4
fi

echo "Removing previous submodules"
git rm -r cmdstan/stan/lib/stan_math/stan/math/torsten cmdstan/stan/lib/stan_math cmdstan/stan cmdstan stanc3
git commit -m "rm previous container"

# git rm leaves untracked/ignored files intact. If they block a subtree add,
# let Git report it instead of deleting files that do not belong to this script.
echo "Adding cmdstan ${cmdstan_branch} branch"
git subtree add --prefix=cmdstan --squash cmdstan "${cmdstan_branch}"
git rm -r cmdstan/stan
git commit -m "rm stan"
echo "Adding stan ${stan_branch} branch"
git subtree add --prefix=cmdstan/stan --squash stan "${stan_branch}"
git rm -r cmdstan/stan/lib/stan_math
git commit -m "rm math"
echo "Adding math ${math_branch} branch"
git subtree add --prefix=cmdstan/stan/lib/stan_math --squash math "${math_branch}"
git rm -r cmdstan/stan/lib/stan_math/stan/math/torsten
git commit -m "rm torsten_math"
echo "Adding torsten_math ${torsten_math_branch} branch"
git subtree add --prefix=cmdstan/stan/lib/stan_math/stan/math/torsten --squash torsten_math "${torsten_math_branch}"


# include stanc3 for debugging
echo "Adding stanc3 ${stanc3_branch} ref"
git subtree add --prefix=stanc3 --squash stanc3 "${stanc3_branch}"
