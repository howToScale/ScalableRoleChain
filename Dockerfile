FROM python:3.11-bookworm
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y gdb 
RUN pip3 install pipenv
COPY . /litefull-tmp/
RUN cd /litefull-tmp && pipenv install --system && cd / && rm -R /litefull-tmp 
ENV PYTHONPATH=/litefull/src
WORKDIR /litefull/bin
