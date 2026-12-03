# How to ask Jarvis or Friday to open the learning window

Jarvis can answer in conversation, open a visual lesson, work a numerical problem step by step, or run MATLAB/Octave. Use the wording below to choose the view you want.

## A visual lesson for a concept

Use **visualise/visualize**, **animate**, **simulate**, **draw**, **visually**, **in 3D**, or ask to see it **in Jarvis's window**. A clear request opens the lesson directly:

> Visualise how a transistor amplifies a signal.
>
> Animate a wave on a string.
>
> Simulate a pendulum and explain each step.
>
> Explain entropy visually.
>
> Show me in the window how a capacitor charges.
>
> Fourier series visualize karala pennanna. Entropy eka window eke pennanna.
>
> වින්ඩෝ එකේ පෙන්නන්න. ඇනිමේෂන් එකක් එක්ක තරංග පෙන්නන්න.

After Jarvis has explained a concept, **“show me”**, **“visualise it”**, or **“yes”** to his offer opens the same lesson for that explanation. During a lesson, say **next**, **back**, **again**, **pause**, or **continue**.

Include the actual question, values, units and conditions when you want a particular case. For example, **“Visualise gradient descent for f(x)=x², starting at x=4, with learning rate 0.2 for five iterations.”** A general supervised-learning overview can use the tested synthetic training example; requests for your own data, settings or a different model go to the question-based planner instead.

Each step should show what Jarvis is explaining. Tested scenes and calculated graphs cover supported cases; other topics can use generated diagrams or sketches. A drawing that displays successfully can still contain factual mistakes. Jarvis cannot guarantee a perfect visual or solution for every subject. Failed sketches are retried, then replaced by a labelled explanation diagram.

## A numerical problem with calculations

Include **“solve this step by step”** or **“work through this problem”**, then say or paste the full question with its numbers and parts. Jarvis opens the worked-problem window, computes the steps with SymPy, and shows the working and animation. Typing or pasting the values is most reliable because speech recognition can transcribe numbers as words.

> Solve this step by step: a car starts from rest and accelerates at 2.5 m/s² for 8 s, then brakes at 6 m/s² until it stops. Find its top speed and braking distance.

You can also use **“take me through this question”**, **“walk me through this problem”**, or **“help me solve this”**. For a question on paper, click **Solve from a photo or PDF** in Jarvis's window.

Sinhala and Singlish also work: **“විසඳන්න”**, **“ගණනය කරන්න”**, **“meka solve karanna”**, or **“visandanna”**, followed by the full question and its numbers.

Then say **hint**, **next step**, **part b**, **back**, **full solution**, **I got 33.3**, **practice**, or **summary**. You can also say **“b kotasa pennanna”**, **“hint ekak denna”**, **“ilaga piyawara”**, or **“mulu uththaraya pennanna”**. Questions about a part of the open problem keep that problem's context. See [worked problems](PROBLEMS.md).

## MATLAB or Octave

Name the environment and the action. For example:

> Solve this damped oscillator in MATLAB, show the code and plot on the board, and explain each step.
>
> In Octave, calculate the mean and standard deviation of these values and show the results.

Jarvis writes the code and shows it in his window. Read it and click **Yes, do it** in the confirmation box to approve it. Voice and typing can only cancel (**“no”**, **“epa”**); saying **“yes”** keeps the box waiting for your click. The output and figures then appear on the board. Saying only **“visualise this”** does not request a MATLAB/Octave run; name MATLAB or Octave and say **run**, **solve**, **calculate**, or **plot**.

## Formulas and graphs on the board

Say **“Put the working on the board”** or **“Plot sin x and cos x on the board”**. These requests use the model's board tools, so the model may sometimes answer in conversation. Use **“visualise”** when you specifically want a visual lesson.

News and weather maps, videos, and the 3D parts explorer have their own tools. For the explorer, say **“show me a car taken apart”** or **“show me the inside of an engine”**.

## If the window does not open

Make sure Jarvis is running with the window enabled in `config/settings.toml` (`[window] enabled = true`). For a numeric problem, include the full question, at least two numeric values, and a solve or step-by-step phrase. If spoken numbers are transcribed as words and the problem view does not open, type or paste the question instead. For MATLAB/Octave, name the environment and the action. The lesson and problem routes need a working Jarvis window; MATLAB/Octave also needs an installed engine and your approval for each run.
