Installation
============

Manim runs on Python 3.12 or higher.

System requirements are:

- `FFmpeg <https://ffmpeg.org/>`__
- `OpenGL <https://www.opengl.org/>`__ (included in python package ``PyOpenGL``)
- `LaTeX <https://www.latex-project.org>`__ (optional, if you want to use LaTeX)
- `Pango <https://pango.org>`__ (only for Linux)


Install FFmpeg
--------------

Follow the instructions for your platform, then run ``ffmpeg -version`` to check
that the installation succeeded.

Windows
^^^^^^^

.. code-block:: bat

   choco install ffmpeg

Linux
^^^^^

.. code-block:: sh

   sudo apt update
   sudo apt install ffmpeg

macOS
^^^^^

.. code-block:: sh

   brew install ffmpeg


Directly
--------

.. code-block:: sh

   # Install phanimgl from PyPI, once it is published there
   pip install phanimgl

   # Try it out
   phanim


From this checkout
------------------

This repository is a Python project. Its metadata and dependencies live in
``pyproject.toml``, and the exact versions live in ``uv.lock``. `uv
<https://docs.astral.sh/uv/>`__ reads both files and builds the environment for
you. It needs Python 3.12 or newer, and ``uv`` can download that Python for you.

.. code-block:: sh

   # Make .venv and install this checkout in editable mode
   uv sync

   # Try it out
   uv run phanim example_scenes.py OpeningManimExample
   # or
   uv run phanim-render example_scenes.py OpeningManimExample

Add ``--extra typst`` to ``uv sync`` to install the optional Typst support.

The same commands work on Windows, macOS and Linux. With pip, in an environment
that has Python 3.12, ``pip install -e .`` installs the checkout in editable
mode too.

If you run the above command and no error message appears,
then you have successfully installed all the environments required by manim.

From this checkout (Windows)
----------------------------

1. `Install
   FFmpeg <https://www.wikihow.com/Install-FFmpeg-on-Windows>`__, and make sure that its path is in the PATH environment variable.
2. Install a LaTeX distribution.
   `TeXLive-full <http://tug.org/texlive/>`__ is recommended.
3. Install the remaining Python packages.

.. code-block:: sh

   git clone https://github.com/3b1b/manim.git
   cd manim
   uv sync
   uv run phanim example_scenes.py OpeningManimExample

For Anaconda
------------

-  Install FFmpeg and LaTeX as above.
-  Clone the repository and set up the environment using

.. code-block:: sh

   git clone https://github.com/3b1b/manim.git
   cd manim
   conda create -n manim python=3.12
   conda activate manim
   pip install -e .
