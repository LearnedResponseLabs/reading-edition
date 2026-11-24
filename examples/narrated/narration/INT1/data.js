window.NARRATION = {
 "item": "INT1",
 "title": "INT1 · two and three groups",
 "sitting": "Sitting 1",
 "scene": "groups",
 "mode": "sliders",
 "explainer": "../figure/index.html",
 "base": null,
 "written_tag": "Two definitions compared",
 "written_note": "",
 "written": "",
 "lean_tag": "Lean · the definitions compared",
 "lean": "",
 "lean_where": "Toy/Compare.lean",
 "lean_note": "",
 "defs": {},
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
 "rows": [
  {
   "label": "Two groups",
   "written": "<p>Twice a natural number <i>n</i> is 2<i>n</i>.</p>",
   "lean": [
    {
     "name": "Toy.twice",
     "where": "Toy/Compare.lean, line 3",
     "code": "def twice (n : Nat) : Nat := 2 * n"
    }
   ]
  },
  {
   "label": "Three groups",
   "written": "<p>Three times a natural number <i>n</i> is 3<i>n</i>.</p>",
   "lean": [
    {
     "name": "Toy.thrice",
     "where": "Toy/Compare.lean, line 4",
     "code": "def thrice (n : Nat) : Nat := 3 * n"
    }
   ]
  }
 ],
 "tracks": [
  {
   "id": "math",
   "label": "Math",
   "goal": "Two and three groups of the same objects.",
   "beats": [
    {
     "say": "Two groups of three objects give six.",
     "seconds": 2,
     "row": "Toy.twice",
     "written": [
      [
       "Twice a natural number",
       0
      ]
     ],
     "lean": [],
     "defs": [],
     "drive": {
      "set": {
       "initial": true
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
     "say": "Three groups of three objects give nine.",
     "seconds": 2,
     "row": "Toy.thrice",
     "written": [
      [
       "Three times a natural number",
       0
      ]
     ],
     "lean": [],
     "defs": [],
     "drive": {
      "set": {
       "groups": 3
      },
      "light": {
       "group": "total"
      }
     },
     "expect": {
      "near": {
       "total": 9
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
   "goal": "Check each definition against its sentence.",
   "beats": [
    {
     "say": "Twice n is Lean's twice: two times its input. Check this definition before going on.",
     "seconds": 2,
     "row": "Toy.twice",
     "written": [
      [
       "Twice a natural number",
       0
      ]
     ],
     "lean": [
      [
       "2 * n",
       0
      ]
     ],
     "defs": [],
     "drive": {
      "set": {
       "initial": true
      },
      "light": {
       "group": "dots"
      }
     },
     "expect": null,
     "wiggle": null,
     "pairs": true
    },
    {
     "say": "Three times n is Lean's thrice. The multiplier changes; the input stays a natural number.",
     "seconds": 2,
     "row": "Toy.thrice",
     "written": [
      [
       "Three times a natural number",
       0
      ]
     ],
     "lean": [
      [
       "3 * n",
       0
      ]
     ],
     "defs": [],
     "drive": {
      "set": {
       "groups": 3
      },
      "light": {
       "group": "dots"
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
