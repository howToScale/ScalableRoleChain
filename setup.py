#!/usr/bin/env python3

from setuptools import setup, find_packages

setup(
    name='litefull',
    version='0.0.1',
    description="""Python implementation of lite-full""",
    python_requires='>=3.7,<4',
    install_requires=["kademlia>=2.2", "trie>=1.4", "pycryptodome", "pyyaml", "yappi", "expiringdict", "matplotlib", "graphviz","pdb_attach"],
    zip_safe=False,
    keywords='ethereum blockchain dht merkle trie',
    packages=find_packages('src'),
    package_dir={"": "src"},
    classifiers=[
        'Development Status :: 2 - Pre-Alpha',
        'Intended Audience :: Developers',
        'Natural Language :: English',
        "Operating System :: OS Independent",
        'Programming Language :: Python :: 3',
        'Programming Language :: Python :: 3.11',
        'Topic :: Software Development',
        'Topic :: Utilities',
    ],
)
