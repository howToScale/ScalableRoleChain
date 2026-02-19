# ScalableRoleChain
Modular and scalable blockchain emulator with role-based node architecture. It decouples validation, block production and state storage, enabling nodes to run with minimal local data while relying on a DHT for distributed persistence. Reduces sync overhead and lowers hardware barriers to decentralization.

## Configuration

See `data/config.yml`.

Configuration is reloaded when issuing `make start`.

## How to update the docker image

Docker image is built by command `make image`. However, as by its `Dockerfile`, it install all python packages specified in `Pipfile.lock`.  If new dependencies are added, `Pipfile.lock` should be recreated. This is done by using the `pipenv` command which manages the virtualenv and the packages you installed in that virtualenv. First be sure that you have `pipenv`. You can "enter" into the virtualenv with `pip shell` or run with the venv without entering it with `pip run`. To list the packages installed in the venv do `pip run pip list`. 

To install a new pakcakge `pipenv install *packagename*`, which also update the `Pipfile.lock` or `pipenv run pip install *packagename*` and then `pipenv lock`.  As far as I know, the dependency resolution of `pip` is smarter, hence the second form may be preferred.  To install all packages in `Pipfile.lock` (keeping exactly the same versions) in the virtual env, run `pipenv run pipenv install`. However this is not very useful since the virtualenv is supposed to be used in the container, hence just run `make image` and test it, before committing the `Pipfile.lock` in the repository (unless you have to run and test the software outside the container).  

## Start

The following is a list of commands to start and stop the experiment

```
make up -j
make completeBoot  ## this asks password for sudo to create user-writable /var/run/netns directory
make start
make stopCreator
make stop
make teardown
```

To configure the *time inflation* 

`make confSlow%` where  % is a number that is the time inflation factor, e.g. `make confSlow5`
After `make stop` it is possible to run `make stats` to print statistics



## BPF

There should be the command `bpftool` installed (in ubuntu this is in `linux-tools-<kernel version>-generic`).

The `clang` compiler should be installed.

The linux headers should be installed.

## Packages required to run the make scripts

This is the list of packages of a working environment using Python 3.9.17 (the Docker file specify Python 3.9 to run within the container). Most of them are required.

```
`--> pip list              

Package      Version
------------ ---------
berkeleydb   18.1.8
certifi      2024.2.2
distlib      0.3.8
filelock     3.14.0
networkx     3.2.1
numpy        1.26.4
pgrep        2020.12.3
pip          24.0
pipenv       2023.12.1
platformdirs 4.2.2
PyYAML       6.0.1
setuptools   69.5.1
virtualenv   20.26.2

plus, for make stats

matplotlib          3.9.0
docker              7.0.0
```

`berkleydb` depends on `sudo apt install libdb-dev`

`ifconfig` should be installed `sudo apt install net-tools`

