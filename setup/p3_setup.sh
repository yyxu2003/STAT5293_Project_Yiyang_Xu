#!/usr/bin/env bash
# P3: CloudWatch agent + JSON log format for httpd (run from ~/environment)
set -euo pipefail
sudo yum install -y amazon-cloudwatch-agent
wget -q https://aws-tc-largeobjects.s3.us-west-2.amazonaws.com/CUR-TF-200-ACCAP4-1-91575/capstone-4-clickstream/s3/config.json
sudo mv config.json /opt/aws/amazon-cloudwatch-agent/bin/
sudo cp /etc/httpd/conf/httpd.conf /etc/httpd/conf/httpd.conf.bup
ln -sfn /etc/httpd/conf /home/ec2-user/environment/httpdconf
sudo chown -R ec2-user /etc/httpd/conf
cp ~/environment/MLEforStats/setup/httpd.conf /etc/httpd/conf/httpd.conf
sudo mkdir -p /var/log/www/error /var/log/www/access
