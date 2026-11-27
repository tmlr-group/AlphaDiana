<!-- Diana repository directory guide -->

# Mathematics references

The indexes group reference notes by topic and describe the upstream material.
The graph subdirectory covers graph concepts and algorithms.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`graph/`](graph/README.md) | Topic notes cover graph representations, traversal, spanning trees, flow and applications. |
| [`abstract-algebra.md`](abstract-algebra.md) | **Scope**: Groups, rings, fields, homomorphisms, quotient structures, Galois theory **Lines**: ~420 **Last Updated**: 2025-10-25 |
| [`category-theory-foundations.md`](category-theory-foundations.md) | **Scope**: Categories, functors, natural transformations, limits/colimits, adjunctions, Yoneda lemma **Lines**: ~450 **Last Updated**: 2025-10-25 |
| [`differential-equations.md`](differential-equations.md) | **Scope**: ODEs, PDEs, analytical and numerical methods, stability analysis **Lines**: ~400 **Last Updated**: 2025-10-25 |
| [`INDEX-LOCAL.md`](INDEX-LOCAL.md) | The `references/` folder contains domain-specific math notes adapted from `rand/cc-polymath/skills/math`. |
| [`INDEX.md`](INDEX.md) | **Total Skills**: 11 **Category**: math |
| [`linear-algebra-computation.md`](linear-algebra-computation.md) | **Efficient Matrix Multiplication** ```python import numpy as np |
| [`number-theory.md`](number-theory.md) | **Scope**: Primes, divisibility, modular arithmetic, Diophantine equations, quadratic residues, cryptography **Lines**: ~400 **Last Updated**: 2025-10-25 |
| [`numerical-methods.md`](numerical-methods.md) | **Initial Value Problems (IVP)** ```python import numpy as np from scipy.integrate import solve_ivp, odeint import matplotlib.pyplot as plt |
| [`optimization-algorithms.md`](optimization-algorithms.md) | **Gradient Descent Framework** ```python import numpy as np from numpy.linalg import norm |
| [`probability-statistics.md`](probability-statistics.md) | **Common Continuous Distributions** ```python import numpy as np from scipy import stats import matplotlib.pyplot as plt |
| [`set-theory.md`](set-theory.md) | **Scope**: ZFC axioms, ordinal and cardinal arithmetic, axiom of choice, transfinite induction, forcing **Lines**: ~380 **Last Updated**: 2025-10-25 |
| [`topology-algebraic.md`](topology-algebraic.md) | **Scope**: Fundamental groups, homology, homotopy, covering spaces, computational topology **Lines**: ~420 **Last Updated**: 2025-10-25 |
| [`topology-point-set.md`](topology-point-set.md) | **Scope**: General topology, metric spaces, topological properties, continuity **Lines**: ~400 **Last Updated**: 2025-10-25 |
| [`UPSTREAM-DISCOVER-MATH.md`](UPSTREAM-DISCOVER-MATH.md) | Provides automatic access to comprehensive math skills. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Advanced mathematics skill](../README.md).
