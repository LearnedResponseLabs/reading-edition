window.NARRATION = {
 "item": "S01",
 "title": "S01 · the defining equation",
 "sitting": "Sitting 1",
 "scene": "groups",
 "mode": "sliders",
 "explainer": "../figure/index.html",
 "base": null,
 "written_tag": "Paper's Definition 1",
 "written_note": "A synthetic paper: its only definition is doubling.",
 "written": "<p><span class=\"wseg\" data-k=\"for\">For every natural number <i>n</i>,</span> <span class=\"wseg\" data-k=\"eq\"><i>d</i>(<i>n</i>) = 2<i>n</i></span>.</p>",
 "lean_tag": "Lean · the defining equation",
 "lean": "example (n : Nat) : double n = 2 * n := rfl",
 "lean_where": "Challenge/Toy.lean, line 5",
 "lean_note": "Proved by rfl: both sides compute to the same number.",
 "defs": {
  "double": {
   "file": "Toy/Defs.lean",
   "line": 4,
   "text": "def double (n : Nat) : Nat := 2 * n"
  }
 },
 "initial": {
  "groups": 2,
  "each": 3
 },
 "sliders": [
  [
   "groups",
   "groups",
   1,
   4,
   1
  ],
  [
   "each",
   "objects in each group",
   1,
   5,
   1
  ]
 ],
 "tracks": [
  {
   "id": "math",
   "label": "Math",
   "goal": "What doubling means, in groups of objects.",
   "beats": [
    {
     "say": "Doubling a number n means two groups of n objects.",
     "seconds": 2,
     "written": [
      "eq"
     ],
     "lean": [],
     "defs": [],
     "drive": {
      "set": {
       "initial": true
      },
      "light": {
       "group": "dots"
      }
     },
     "expect": {
      "near": {
       "groups": 2
      }
     },
     "wiggle": null,
     "pairs": false
    },
    {
     "say": "With three in each group, the two groups hold six: d(3) = 6.",
     "seconds": 2,
     "written": [
      "eq"
     ],
     "lean": [],
     "defs": [],
     "drive": {
      "set": {
       "each": 3
      },
      "light": {
       "group": "total"
      }
     },
     "expect": {
      "near": {
       "total": 6
      }
     },
     "wiggle": null,
     "pairs": false
    },
    {
     "say": "As each group grows, the total grows twice as fast.",
     "seconds": 2.5,
     "written": [],
     "lean": [],
     "defs": [],
     "drive": {
      "set": {
       "each": 1
      },
      "sweep": {
       "key": "each",
       "from": 1,
       "to": 5
      },
      "light": {
       "group": "total"
      }
     },
     "expect": {
      "near": {
       "total": 10
      }
     },
     "wiggle": null,
     "pairs": false
    }
   ]
  },
  {
   "id": "compare",
   "label": "Compare",
   "goal": "Check the Lean statement against the paper's, clause by clause.",
   "beats": [
    {
     "say": "The paper's n, any natural number, is Lean's n of type Nat.",
     "seconds": 2,
     "written": [
      "for"
     ],
     "lean": [
      [
       8,
       17
      ]
     ],
     "defs": [],
     "drive": {
      "set": {
       "initial": true
      },
      "light": null
     },
     "expect": null,
     "wiggle": null,
     "pairs": true
    },
    {
     "say": "Its d(n) = 2n is Lean's double n = 2 * n, where double is defined as two times its input.",
     "seconds": 2.5,
     "written": [
      "eq"
     ],
     "lean": [
      [
       20,
       36
      ]
     ],
     "defs": [
      "double"
     ],
     "drive": {
      "set": {},
      "light": {
       "group": "total"
      }
     },
     "expect": null,
     "wiggle": null,
     "pairs": true
    }
   ]
  }
 ],
 "music": null
};
