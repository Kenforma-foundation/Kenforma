# Auto-dim rubric

House dimensioning conventions for `kenforma autodim --ai`. This file is
**yours**, not kenforma's: it ships as a scaffold with every value left
blank, and the values you write are your company's practice.

Where a convention is left blank, auto-dim falls back to ASME Y14.5
standard practice. So an empty file is a valid file — fill in only the
conventions where your house rule differs from the standard, or where
you want the AI to stop re-deciding it on every part.

Keep entries short and imperative, the way you would tell a new drafter.
One or two lines each is plenty; the whole file is meant to stay under
about five pages. Examples of the shape (from
`docs/drawings-architecture.md`):

> For rocket-engine components, the primary datum is the bore axis
> unless explicitly overridden.

> Hole patterns get position tolerance MMC from the bore datum.

Written to `~/.kenforma/autodim_rubric.md` by `kenforma autodim
--init-rubric`. Pass a different file with `kenforma autodim
--rubric PATH`.

---

## 1. Datum selection

### 1.1 Primary datum

<!-- Which feature is the primary datum by default, and when is it not? -->

### 1.2 Secondary datum

<!-- e.g. the mounting face, a bore axis, the longest flat. -->

### 1.3 Tertiary datum

<!-- What locks the last degree of freedom by default? -->

## 2. Tolerance defaults

### 2.1 Linear tolerance

<!-- Default linear tolerance, and any per-size or per-feature bands. -->

### 2.2 Angular tolerance

<!-- Default angular tolerance. -->

## 3. GD&T conventions

### 3.1 Position tolerance on hole patterns

<!-- When position vs plain linear dimensioning; datum reference frame. -->

### 3.2 Surface profile vs flatness + position

<!-- Which to prefer on mating faces, and when. -->

### 3.3 MMC vs RFS

<!-- Default material condition modifier, and where it does not apply. -->

## 4. Inspection conventions

### 4.1 Default inspection method

<!-- e.g. CMM-default; favour GD&T over tight linear dimensioning. -->

### 4.2 Surface texture

<!-- Default surface finish callout, and where it is called out at all. -->

## 5. Threaded features

### 5.1 Tap-drill convention

<!-- How tapped holes are dimensioned: thread spec, tap drill, depth. -->

### Optional: cosmetic thread display

<!-- Whether threads are shown cosmetically on the drawing, and how. -->
